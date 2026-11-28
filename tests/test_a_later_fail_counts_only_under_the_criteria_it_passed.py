"""q_V's later fail is a fail «as delivered under the criteria it passed» (§15.4): a PASS reopened, then revised to new
criteria, then FAILed over the same logged result, is no refuted PASS.

The audit of 2026-11-28 (K5): REOPEN set the node's «reopened from a pass» marker, and a criteria-changing revision after
it never cleared it, so the FAIL under the new criteria booked the old PASS false.

CONTROL: drop the clearing in `_apply_spec` → `false_positive` reads True and q_V falls."""
import pytest

from gfso import tools as T
from gfso.core.graph import metrics as M
from gfso.core.types import TaskId
from tests.support import REGISTER, criterion, make_engine

B = TaskId("b")


def _pc(v, name="file_exists", beh="NEVER.txt exists"):
    return [{"criterion": name, "verdict": v, "evidence": f"ran `ls`: {v}", "behaviours": [beh],
             "probe": [{"behaviour": f"{name} holds", "command": f"check {name}", "expect": "it holds"},
                       {"behaviour": beh, "command": "ls NEVER.txt", "expect": "NEVER.txt"}]}]


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def test_a_fail_under_revised_criteria_does_not_refute_the_reopened_pass():
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("c2")], "accepted_risks": REGISTER},
                  assignee="boss")
    e.wait_idle()
    T.decompose(e, "root", [{"task_id": "b", "assignee": "exec-1", "covers": ["c2"], "spec": {
        "description": "b", "criteria": [criterion("file_exists", "NEVER.txt exists")]}}],
        accepted_risks=REGISTER, agent="boss")
    e.wait_idle()
    T.signal(e, "b", "ACCEPT", "exec-1")
    T.signal(e, "b", "DELIVER", "exec-1", result="R1")
    e.record_exec_verdict(B, "PASS", [], "instrument", per_criterion=_pc("pass"))
    T.signal(e, "b", "PASS", "boss")
    e.wait_idle()
    assert e.graph.get_state(B).name == "DONE"
    T.reopen(e, "b", "boss")
    e.wait_idle()
    T.revise(e, "b", {"description": "b", "criteria": [criterion("other", "OTHER.txt exists")]}, agent="boss")
    e.wait_idle()
    assert not e.graph.get_task(B).reopened_from_pass
    T.signal(e, "b", "ACCEPT", "exec-1")
    T.signal(e, "b", "DELIVER", "exec-1", result="R1")
    try:
        e.record_exec_verdict(B, "FAIL", ["other"], "instrument", per_criterion=_pc("fail", "other", "OTHER.txt exists"))
    except Exception:          # noqa: BLE001 — the record's own refusals are not this test's subject
        pass
    T.signal(e, "b", "FAIL", "boss", failed_criteria=["other"])
    e.wait_idle()
    assert not e.graph.get_task(B).false_positive
    e.stop()
