"""An unchanged re-delivery is no new attempt: the very tree a standing FAIL judged is refused re-delivery at every door,
and the rework packet says so. V is a function of the delivered result (§2.3, §8.6), and DELIVER presents the result as
it stands (§11.3): a second validator over the same files, saying pass, would be a verdict on nothing new — and the
engine recorded it, PASS → DONE (critic on 6ba1476b). The lifts are the executor's own: change the work, or CHALLENGE
the criterion (§12.16 (ii)). Measured 2026-10-25 on two AUTO projects whose plan the user gave whole: root.joins
(GB_sql_database_tngo2o700) and root.scaffold (tngn3j412) were each FAILed four times over ONE git tree, the executor
re-handing it while its report said the fix lay in another node's file. No count of FAILs owes a split: no count
measures κ (`test_equal_fails_do_not_measure_kappa`).

CONTROLS: drop `refailed_tree` from `validation._deliver_rules`, and the first two tests go red; let `commit_all`
return the commit, not its tree, and the third does; drop `artifact` from the sqlite row, and the fourth does; drop the
FAIL's probes from the rework (`packets._why_it_failed`), and the fifth does.
"""
from __future__ import annotations

import shutil
from datetime import datetime

import pytest

import gfso.delegate as D
import gfso.tools as T
import gfso.validate as VAL
from gfso import packets
from gfso.adapters.snapshots import BuildFailed, NotTheDelivery
from gfso.adapters import worktrees as W
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import Signal, State, TaskId
from gfso.engine.audit import AuditEntry, AuditLog
from gfso.issuer import ISSUER_SCHEMA
from gfso.reports import report_into_signals
from gfso.sessions import EXECUTOR_SCHEMA
from gfso.validate import _SCOPE_VALIDATOR_SCHEMA, _VALIDATOR_SCHEMA
from tests.support import criterion, make_engine, REGISTER
from tests.test_equal_fails_do_not_measure_kappa import _leaf, _leaves
from tests.test_a_node_works_in_its_own_place import _repo
from tests.test_one_session_carries_a_scope import _entry, _free_claim
from tests.test_validate_result import _ValidatorLLM


def _fail_over(e, tid, crit, tree, probe=None):
    """One round of `tid`: delivered as the files `tree` names, FAILed on `crit` — by the validator's own `probe`, if
    one is given, beside the criterion's pinned one."""
    t = e.graph.get_task(TaskId(tid))
    ex = str(t.assignee)
    if t.state == State.OFFERED:
        assert D._signal(e, t.id, Signal.ACCEPT, ex)
    assert D._signal(e, t.id, Signal.DELIVER, ex, result="r", self_validation="PASS", artifact=tree)
    e.wait_idle()
    key = _free_claim(e, tid)
    entry = _entry(tid, crit, "fail")
    entry["probe"] += [{"command": probe, "expect": "an error", "behaviour": f"{crit} holds"}] if probe else []
    e.record_exec_verdict(t.id, "FAIL", [crit], "val-1", per_criterion=[entry],
                          require_probe=True, log_at=key.log_at if key else None)
    if key:
        e.claims.end_validation(key)
    iss = str(e.graph.issuer_of(t.id))
    assert (D._signal(e, t.id, Signal.FAIL, "val-1", failed_criteria=(crit,), reason="no")
            or D._signal(e, t.id, Signal.FAIL, iss, failed_criteria=(crit,), reason="no"))
    e.wait_idle()


def _refused(e, out, tid="root.a"):
    """`out` a door's answer: the DELIVER refused naming the standing FAIL and its criterion, the node still in rework."""
    assert out in (None, False) or (isinstance(out, dict) and not out.get("accepted")), out
    said = e.audit_log(TaskId(tid))[-1]
    assert said.signal == Signal.DELIVER and said.rejected and "stands failed on a_ok" in said.error, said
    assert e.graph.get_state(TaskId(tid)) == State.REWORKING


def test_the_tree_a_fail_judged_is_refused_re_delivery_at_every_door(tmp_path, monkeypatch):
    e, _, _ = _leaves(tmp_path, monkeypatch)
    _fail_over(e, "root.a", "a_ok", "tree-1")
    ex = str(_leaf(e).assignee)
    # …a second validator's PASS over the same files buys nothing: the FAIL stands on them
    e.record_exec_verdict(TaskId("root.a"), "PASS", [], "val-2", per_criterion=[_entry("root.a", "a_ok", "pass")])
    _refused(e, D._signal(e, TaskId("root.a"), Signal.DELIVER, ex, result="r", self_validation="PASS",
                          artifact="tree-1"))                                     # the dispatcher's signal
    _refused(e, T.signal(e, "root.a", "DELIVER", ex, result="r", _recorded=("tree-1", "c0ffee01", None)))  # MCP, page
    for name, value in (("commit_all", lambda *a, **k: "tree-1"), ("head", lambda *a, **k: "c0ffee01"),
                        ("merging", lambda *a, **k: False), ("nested", lambda *a, **k: [])):
        monkeypatch.setattr(W, name, value)
    monkeypatch.setattr("gfso.reports.still_unjoined", lambda *a, **k: [])
    monkeypatch.setattr("gfso.reports._settle_internal", lambda *a, **k: None)
    report_into_signals(e, TaskId("root.a"), ex, _leaf(e), {"status": "delivered", "summary": "s"}, "delivered",
                        type("L", (), {"calls": []})(), lambda s: None, workspace=("b", "p", "gfso/x/a"))
    e.wait_idle()
    _refused(e, None)                                                             # the executor's report
    assert e.rehanded(TaskId("root.a")) and packets._REHANDED in packets._rework_section(e, _leaf(e))
    # …a changed tree is validated afresh, as ever
    assert D._signal(e, TaskId("root.a"), Signal.DELIVER, ex, result="r", self_validation="PASS", artifact="tree-2")
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.a")) == State.VALIDATING
    assert not e.rehanded(TaskId("root.a"))
    e.stop()


@pytest.mark.parametrize("cause", [BuildFailed("the build ended past the disk bound", "make"),
                                   NotTheDelivery("the checkout ran past the judge's memory bound")])
def test_a_fail_that_decided_nothing_on_the_tree_does_not_refuse_it(tmp_path, monkeypatch, cause):
    """A FAIL the validation's copy or build made (`_unjudged`) judged no criterion on the files — its cause may be
    the system's own bound: the same tree handed in again is validated again. A FAIL decided on the criteria still
    refuses it. CONTROLS: `refailed_tree` without `decided`, the signed FAIL kept, or the record's `unjudged` mark
    unstored, and it goes red."""
    e, _, _ = _leaves(tmp_path, monkeypatch)
    tid, ex = TaskId("root.a"), str(_leaf(e).assignee)
    assert D._signal(e, tid, Signal.ACCEPT, ex)
    assert D._signal(e, tid, Signal.DELIVER, ex, result="r", self_validation="PASS", artifact="tree-1",
                     commit="c0ffee01")
    e.wait_idle()
    e.claims.end_validation(_free_claim(e, "root.a"))

    def unbuilt(*a, **k):
        raise cause
    monkeypatch.setattr(VAL, "_the_build", unbuilt)
    llm = _ValidatorLLM("never read")
    llm.tag_last = lambda stage: None             # …no call to label: nothing was asked
    out = VAL.validate_result(e, "root.a", workdir=str(tmp_path), _llm=llm)
    assert out.get("verdict") == "FAIL" and e.current_exec_verdict(tid).get("unjudged"), out
    assert D._signal(e, tid, Signal.FAIL, str(e.graph.issuer_of(tid)), failed_criteria=("a_ok",), reason="unbuilt")
    e.wait_idle()
    assert D._signal(e, tid, Signal.DELIVER, ex, result="r", self_validation="PASS", artifact="tree-1",
                     commit="c0ffee01")
    e.wait_idle()
    assert e.graph.get_state(tid) == State.VALIDATING and not e.rehanded(tid)
    # …a FAIL decided on the criteria over that tree locks it as ever
    key = _free_claim(e, "root.a")
    e.record_exec_verdict(tid, "FAIL", ["a_ok"], "val-1", per_criterion=[_entry("root.a", "a_ok", "fail")],
                          require_probe=True, log_at=key.log_at)
    e.claims.end_validation(key)
    assert D._signal(e, tid, Signal.FAIL, str(e.graph.issuer_of(tid)), failed_criteria=("a_ok",), reason="no")
    e.wait_idle()
    _refused(e, D._signal(e, tid, Signal.DELIVER, ex, result="r", self_validation="PASS", artifact="tree-1",
                          commit="c0ffee01"))
    e.stop()


def test_equal_fails_over_changed_trees_owe_no_split_and_the_refusal_is_said(tmp_path, monkeypatch):
    e, _, d = _leaves(tmp_path, monkeypatch)
    for tree in ("tree-1", "tree-2", "tree-3"):
        _fail_over(e, "root.a", "a_ok", tree)
    assert not D._signal(e, TaskId("root.a"), Signal.DELIVER, str(_leaf(e).assignee), result="r",
                         self_validation="PASS", artifact="tree-3")
    e.wait_idle()
    assert not d._split_owed_said(_leaf(e)) and e.split_owed(TaskId("root.a")) is None
    packet = packets._rework_section(e, _leaf(e))
    # the contract stays the suspect — an unchanged re-delivery only sharpens that — and the packet says what moves it
    assert "a_ok failed in each of the last 3 rounds" in packet and packets._REHANDED in packet, packet
    assert "the node is split" not in packet, packet
    _fail_over(e, "root.a", "a_ok", "tree-4")             # four attempts: the work is not there yet, κ is not shown
    assert not d._split_owed_said(_leaf(e)) and e.split_owed(TaskId("root.a")) is None
    assert packets._REHANDED not in packets._rework_section(e, _leaf(e))
    e.stop()


@pytest.mark.skipif(shutil.which("git") is None, reason="the node workspaces are git worktrees")
def test_a_delivery_is_named_by_its_files_not_by_its_commit(tmp_path):
    base = _repo(tmp_path / "ws")
    place = tmp_path / "place"
    W.ensure(base, place, "gfso/p/a", base)
    (place / "a.py").write_text("x = 1\n")
    first = W.commit_all(base, place, "gfso: a delivery", "exec-1")
    assert W.commit_all(base, place, "gfso: a delivery", "exec-1") == first     # a new commit, the same files
    (place / "a.py").write_text("x = 2\n")
    assert W.commit_all(base, place, "gfso: a delivery", "exec-1") not in (first, "")


def test_what_a_deliver_handed_over_is_on_its_row_after_a_restart(tmp_path, monkeypatch):
    db = str(tmp_path / "p.db")
    AuditLog(SqliteStorage(db)).record(AuditEntry(timestamp=datetime.now(), task_id=TaskId("n"), signal=Signal.DELIVER,
                                                  old_state=State.EXECUTING, new_state=State.VALIDATING, effects=(),
                                                  artifact="2c3e0b54", commit="c0ffee01"))
    got = AuditLog(SqliteStorage(db)).get_entries()[0]
    assert (got.artifact, got.commit) == ("2c3e0b54", "c0ffee01")
    # …and the report puts it there: the tree its delivery commit names
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "n", {"description": "the work", "accepted_risks": REGISTER, "criteria": [criterion("g", "G")]},
                  assignee="worker")
    T.signal(e, "n", "ACCEPT", "worker")
    monkeypatch.setattr(W, "commit_all", lambda *a, **k: "2c3e0b54")
    monkeypatch.setattr(W, "head", lambda *a, **k: "c0ffee01")
    monkeypatch.setattr(W, "merging", lambda *a, **k: False)
    monkeypatch.setattr(W, "nested", lambda *a, **k: [])
    monkeypatch.setattr("gfso.reports.still_unjoined", lambda *a, **k: [])
    monkeypatch.setattr("gfso.reports._settle_internal", lambda *a, **k: None)
    report_into_signals(e, TaskId("n"), "worker", e.graph.get_task("n"), {"status": "delivered", "summary": "s"},
                         "delivered", type("L", (), {"calls": []})(), lambda s: None, workspace=("b", "p", "gfso/x/n"))
    e.wait_idle()
    assert [(x.artifact, x.commit) for x in e.audit_log(TaskId("n")) if x.signal == Signal.DELIVER] ==         [("2c3e0b54", "c0ffee01")]
    e.stop()


def test_every_probe_the_fail_observed_reaches_the_rework(tmp_path, monkeypatch):
    """Inv-3: the FAIL's failed criteria and what was observed go to the executor with the FAIL."""
    e, _, _ = _leaves(tmp_path, monkeypatch)
    _fail_over(e, "root.a", "a_ok", "tree-1", probe="echo 'SELECT id FROM a, b;' | ./db")
    packet = packets._rework_section(e, _leaf(e))
    assert "probe: `echo 'SELECT id FROM a, b;' | ./db`" in packet, packet
    e.stop()


def test_a_tech_report_names_the_cases_it_is_for_and_every_role_can_file_one():
    said = packets.TECH_REPORT["description"]
    assert not said.startswith("Leave it out")
    for case in ("unchanged result because the fix lies in another node's file", "\"no defect found\" is no report",
                 "moves nothing"):
        assert case in said, case
    for schema in (EXECUTOR_SCHEMA, ISSUER_SCHEMA, _VALIDATOR_SCHEMA, _SCOPE_VALIDATOR_SCHEMA):
        assert schema["properties"]["tech_report"] == packets.TECH_REPORT
