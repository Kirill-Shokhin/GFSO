"""Each metric is a ratio of two sets read off the log; a node is in a set iff the log records the set's event for it
(§15.4). q_Del's numerator is «reassignment for capability_mismatch» — the type the issuer gave (§15.6 dial 3), so an
untyped Del change is in the ASSIGN denominator only. q_V's sets are nodes the log records a PASS for — a node settled
positive without one (an older build's auto_pass row) is in neither. An empty denominator is ⊥."""
import pytest

from gfso import tools as T
from gfso.core.graph import metrics as M
from gfso.core.types import AgentId, DoneReason, RevisionReason, State, TaskId
from tests.support import REGISTER, criterion, make_engine


def _pc(v):
    return [{"criterion": "file_exists", "verdict": v, "evidence": f"ran `ls`: {v}", "behaviours": ["NEVER.txt exists"],
             "probe": [{"behaviour": "file_exists holds", "command": "check file_exists", "expect": "it holds"},
                       {"behaviour": "NEVER.txt exists", "command": "ls NEVER.txt", "expect": "NEVER.txt"}]}]


@pytest.fixture
def e(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    eng = make_engine()
    eng.start()
    yield eng
    eng.stop()


def _split(e, *kids):
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("c1")], "accepted_risks": REGISTER},
                  assignee="boss")
    e.wait_idle()
    T.decompose(e, "root", [{"task_id": k, "assignee": "exec-1", "covers": ["c1"], "spec": {
        "description": k, "criteria": [criterion("file_exists", "NEVER.txt exists")]}} for k in kids],
        accepted_risks=REGISTER, agent="boss")
    e.wait_idle()


def _deliver(e, tid, verdict):
    T.signal(e, tid, "DELIVER", "exec-1", result="R1")
    e.record_exec_verdict(TaskId(tid), verdict, [] if verdict == "PASS" else ["file_exists"], "instrument",
                          per_criterion=_pc(verdict.lower()))
    T.signal(e, tid, verdict, "boss", **({} if verdict == "PASS" else {"failed_criteria": ["file_exists"]}))
    e.wait_idle()


def _pass(e, tid):
    T.signal(e, tid, "ACCEPT", "exec-1")
    _deliver(e, tid, "PASS")
    assert e.graph.get_state(TaskId(tid)) is State.DONE


# ── q_Del ────────────────────────────────────────────────────────────────────

def test_an_untyped_del_change_is_not_a_capability_mismatch(e):
    _split(e, "a", "b")
    T.reassign(e, "a", "exec-2")                          # untyped: the issuer named no cause
    assert M.q_Del(e.graph) == 1.0, "an untyped Del change was counted as a capability mismatch"


def test_only_a_typed_capability_mismatch_counts_over_every_contract_issued(e):
    _split(e, "a", "b", "c")
    e.reassign(TaskId("a"), AgentId("exec-2"), reason=RevisionReason.CAPABILITY_MISMATCH)
    e.reassign(TaskId("b"), AgentId("exec-2"), reason=RevisionReason.OTHER)
    e.reassign(TaskId("c"), AgentId("exec-2"))
    assert M.q_Del(e.graph) == pytest.approx(1 - 1 / 4)   # root, a, b, c issued; a alone typed a mismatch


def test_the_untyped_act_says_it_is_not_counted(e):
    _split(e, "a")
    out = T.reassign(e, "a", "exec-2")
    assert not any("counts_against" in k for k in out), "the reply says the untyped change is charged"


def test_q_del_with_no_contract_issued_is_bottom(e):
    assert M.q_Del(e.graph) is None


# ── q_V ──────────────────────────────────────────────────────────────────────

def test_a_node_settled_positive_without_a_recorded_pass_is_in_neither_set(e):
    _split(e, "a", "b")
    _pass(e, "a")
    b = e.graph.get_task(TaskId("b"))                     # a row an older build closed by its timeout
    b.state, b.done_reason, b.false_positive = State.DONE, DoneReason.AUTO_PASS, True
    e.graph.save_task(b)
    assert M.q_V(e.graph) == 1.0 and M.q_V_reversed(e.graph) == [], "a node with no recorded PASS was counted"


def test_q_v_with_no_recorded_pass_is_bottom(e):
    _split(e, "a")
    a = e.graph.get_task(TaskId("a"))
    a.state, a.done_reason = State.DONE, DoneReason.AUTO_PASS
    e.graph.save_task(a)
    assert M.q_V(e.graph) is None, "settled positive without a PASS on the log gave q_V a denominator"


def test_a_refused_pass_is_not_a_pass_recorded(e):
    """The log keeps a refused signal as provenance; a PASS the check's FAIL refused (Inv-2) recorded no PASS."""
    _split(e, "a")
    T.signal(e, "a", "ACCEPT", "exec-1")
    T.signal(e, "a", "DELIVER", "exec-1", result="R1")
    e.record_exec_verdict(TaskId("a"), "FAIL", ["file_exists"], "instrument", per_criterion=_pc("fail"))
    T.signal(e, "a", "PASS", "boss")
    e.wait_idle()
    assert any(r.signal.name == "PASS" and r.rejected for r in e.audit_log(TaskId("a"))), "the PASS was not refused"
    assert M.q_V(e.graph) is None, "a refused PASS gave q_V a denominator"


def test_the_served_passes_are_the_set_q_v_divides_by(e):
    """A PASS reopened under the criteria it passed and failed on the same result stays in both sets whatever state it
    reaches; the served count of passes read the standing state and lost it."""
    _split(e, "a", "b")
    _pass(e, "a")
    _pass(e, "b")
    T.reopen(e, "a", "boss")
    e.wait_idle()
    T.signal(e, "a", "ACCEPT", "exec-1")
    _deliver(e, "a", "FAIL")
    assert M.q_V(e.graph) == 0.5 and M.q_V_reversed(e.graph) == ["a"]
    assert T.metrics(e)["q_V_from"]["passes"] == 2, "the served population is not q_V's"
