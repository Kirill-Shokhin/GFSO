"""q_V's later fail is a fail «as delivered under the criteria it passed» (§15.4): a PASS reopened, then revised to new
criteria, then FAILed over the same logged result, is no refuted PASS.

The audit of 2026-11-28 (K5): REOPEN set the node's «reopened from a pass» marker, and a criteria-changing revision after
it never cleared it, so the FAIL under the new criteria booked the old PASS false.

CONTROL: drop the clearing in `_apply_spec` → `false_positive` reads True and q_V falls."""
import pytest

from gfso import tools as T
from gfso.core.graph import metrics as M
from gfso.core.types import TaskId
from tests.support import REGISTER, criterion, derived, make_engine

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
    with derived(e, "b", "other"):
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
    assert M.q_V_reversed(e.graph) == [] and M.q_V(e.graph) == 1.0, "a fail under new criteria refuted the old pass"
    e.stop()


def _passed(e, tid="a"):
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("c1")], "accepted_risks": REGISTER},
                  assignee="boss")
    e.wait_idle()
    T.decompose(e, "root", [{"task_id": tid, "assignee": "exec-1", "covers": ["c1"], "spec": {
        "description": tid, "criteria": [criterion("file_exists", "NEVER.txt exists")]}}],
        accepted_risks=REGISTER, agent="boss")
    e.wait_idle()
    T.signal(e, tid, "ACCEPT", "exec-1")
    T.signal(e, tid, "DELIVER", "exec-1", result="R1")
    e.record_exec_verdict(TaskId(tid), "PASS", [], "instrument", per_criterion=_pc("pass"))
    T.signal(e, tid, "PASS", "boss")
    e.wait_idle()
    assert e.graph.get_state(TaskId(tid)).name == "DONE"


def test_a_post_hoc_fail_stays_in_q_v_whatever_the_node_reaches_later():
    """§15.4: «a node belongs to a set iff the log records the set's event for it, whatever state it reaches later».
    The audit's K4 (2026-11-28): the post-hoc FAIL lived only in the per-generation verdict store, and a REOPEN took it
    out of q_V (0.5 → 1.0). CONTROL: read `pass_was_refuted` off the current record again → the reopen erases it."""
    e = make_engine()
    e.start()
    _passed(e)
    e.record_exec_verdict(TaskId("a"), "FAIL", ["file_exists"], "instrument", per_criterion=_pc("fail"))
    e.wait_idle()
    assert M.q_V_reversed(e.graph) == ["a"]
    T.reopen(e, "a", "boss")
    e.wait_idle()
    assert e.graph.get_state(TaskId("a")).name == "OFFERED"
    assert M.q_V_reversed(e.graph) == ["a"] and M.q_V(e.graph) == 0.0, "the reopen erased the discovery event"
    e.stop()


def test_a_fail_before_the_pass_is_no_later_fail():
    """A FAIL of an earlier round, the node then passing, refutes nothing the PASS claimed."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("c1")], "accepted_risks": REGISTER},
                  assignee="boss")
    e.wait_idle()
    T.decompose(e, "root", [{"task_id": "a", "assignee": "exec-1", "covers": ["c1"], "spec": {
        "description": "a", "criteria": [criterion("file_exists", "NEVER.txt exists")]}}],
        accepted_risks=REGISTER, agent="boss")
    e.wait_idle()
    T.signal(e, "a", "ACCEPT", "exec-1")
    T.signal(e, "a", "DELIVER", "exec-1", result="R0")
    e.record_exec_verdict(TaskId("a"), "FAIL", ["file_exists"], "instrument", per_criterion=_pc("fail"))
    T.signal(e, "a", "FAIL", "boss", failed_criteria=["file_exists"])
    e.wait_idle()
    T.signal(e, "a", "DELIVER", "exec-1", result="R1")
    e.record_exec_verdict(TaskId("a"), "PASS", [], "instrument", per_criterion=_pc("pass"))
    T.signal(e, "a", "PASS", "boss")
    e.wait_idle()
    assert e.graph.get_state(TaskId("a")).name == "DONE"
    assert M.q_V_reversed(e.graph) == [] and M.q_V(e.graph) == 1.0
    e.stop()
