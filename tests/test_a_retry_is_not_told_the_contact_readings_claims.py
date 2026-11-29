"""A retry of a refused validation is told what that refused report's OWN validator saw outside the criteria — never a
contact reading's claim kept beside it (`by` contact). Measured on E3 (vb6-sok, sonnet-5-5, 2026-11-29): oracle-correct
work, first report refused ⊥ (a behaviour unprobed); its record carried the contact reader's «contradicts
`meets_the_statement`: '12'+1 prints 13.000»; the retry packet listed it under «what it saw OUTSIDE», and the retry
filed it under the criterion → FAIL of correct work on a reading the statement does not write. The claim reaches the
check only through its own door while `GFSO_CONTACT_CLAIMS` stands (off by default).
CONTROL: list `_gap["outside"]` whole again in `validator_packet` → the first assertion fails."""
from __future__ import annotations

import gfso.tools as T
from gfso.core.types import TaskId
from gfso.packets import validator_packet
from tests.support import REGISTER, criterion, make_engine

OWN = "the program ignores a trailing comment line"
CLAIM = "contradicts `k`: '12'+1 prints 13.000 where SQLite prints 13"


def test_the_retry_packet_carries_its_own_outside_rows_not_the_contact_claims(monkeypatch):
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "root", "criteria": [criterion("g", "G")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "part", "criteria": [criterion("k", "K")]},
                             "assignee": "worker", "covers": ["g"]}], accepted_risks=REGISTER)
    e.wait_idle()
    refused = {"defects": "criterion 'k' — unobserved: expressions", "refusals": 1,
               "outside": [{"what": OWN, "evidence": "read it"},
                           {"what": CLAIM, "evidence": "ran it", "by": "contact", "row": "d53718d73fc3"}]}
    monkeypatch.setattr(type(e), "refused_report_for_this_delivery", lambda self, tid: refused)
    text = validator_packet(e, e.graph.get_task(TaskId("kid")), "built it", ".")
    assert CLAIM not in text and "13.000" not in text, "a contact reading's claim reached the retry"
    assert OWN in text and "YOUR PREVIOUS REPORT ON THIS DELIVERY WAS REFUSED" in text
    e.stop()
