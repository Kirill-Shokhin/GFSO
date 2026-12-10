"""A whole failing where a settled part's own pinned check did not hold on the whole's delivery is the split's claim met at
contact (§8.7 (iii), FM-1.d/FM-1.e): whether the work broke the part or the part's criterion does not hold on the whole
is the split's decomposer's to decide, by re-admission (§11.5). The re-delivery stays admitted (the work may be what
broke it), and the decomposer's repair question opens beside it with the re-cut among its moves: a `reshape` that
unmaps the part takes its check off the whole, and a correct delivery then passes. Read as «the whole's delivery broke
it» alone, an AUTO root whose part's pin was true only while its siblings were stubs FAILed on every delivery with no
question asked of anyone (Inv-8, §12.16 (ii)).

CONTROLS: drop `contested_parts` from `issuer.open_questions` and the AUTO-root test goes red at the question; drop
`unmap` from `issuer._readmit`, at the move; the below-root test likewise at its parent's whole.
"""
from __future__ import annotations

import dataclasses as dc

import pytest

import gfso.tools as T
from gfso import issuer as I
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import AgentId, DoneReason, Signal, SignalData, State, TaskId
from tests.support import REGISTER, criterion
from tests.engines import _Roster, _engine

CAT = {"behaviour": "cat is not built yet", "command": "./cat </dev/null; echo rc=$?",
       "expect": "cat: not implemented\nrc=1"}


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _settled(e, tid):
    e._graph.save_task(dc.replace(e.graph.get_task(TaskId(tid)), state=State.DONE, done_reason=DoneReason.PASS))


def _whole(e, wid, parent=None):
    """`wid` split into a part whose pin holds only while its sibling is a stub, and that sibling — both covering g, both
    settled."""
    if parent is None:
        T.TOOLS["create_task"](e, wid, {"description": "the goal", "criteria": [criterion("g", "G holds")]},
                               assignee="exec-1")
    part = {"task_id": f"{wid}.part", "covers": ["g"], "spec": {"description": "the stub", "criteria": [
        {"name": "stub", "description": "cat answers as a stub", "check": [CAT]}]}}
    sib = {"task_id": f"{wid}.sib", "covers": ["g"], "spec": {"description": "cat", "criteria": [criterion("cat")]}}
    out = T.TOOLS["decompose"](e, wid, [part, sib], accepted_risks=REGISTER)
    e.wait_idle()
    assert not any(isinstance(o, dict) and o.get("error") for o in (out if isinstance(out, list) else [out])), out
    _settled(e, f"{wid}.part")
    _settled(e, f"{wid}.sib")


def _signal(e, wid, sig, **kw):
    t = e.graph.get_task(TaskId(wid))
    by = e.graph.issuer_of(t.id) if sig in (Signal.PASS, Signal.FAIL) else t.assignee
    e.send_signal(SignalData(signal=sig, task_id=t.id, source=AgentId(str(by)), **kw))
    e.wait_idle()
    assert not e.audit_log(t.id)[-1].rejected, e.audit_log(t.id)[-1]


def _delivered(e, wid, tree=None):
    if e.graph.get_task(TaskId(wid)).state == State.OFFERED:
        _signal(e, wid, Signal.ACCEPT)
    _signal(e, wid, Signal.DELIVER, result="the whole", artifact=tree)
    assert e.graph.get_task(TaskId(wid)).state == State.VALIDATING


def _verdict(e, wid, verdict):
    """The whole's validation: its own checks held; the stub's pin, cited, held only where `verdict` is PASS."""
    t = e.graph.get_task(TaskId(wid))
    own = [{"id": probe_id(c.name, p), "behaviour": p.behaviour, "command": p.command, "expect": p.expect, "held": True}
           for c in t.spec.criteria for p in c.check]
    parts = [{"id": probe_id(c.name, p), "held": verdict == "PASS" or p.command != CAT["command"]}
             for c in e.parts_procedure(t.id).get("g", ()) for p in c.check]
    out = e.record_exec_verdict(t.id, verdict, [] if verdict == "PASS" else ["g"], "validator", per_criterion=[
        {"criterion": "g", "verdict": verdict.lower(), "evidence": "ran", "probe": own + parts}])
    assert str(out["verdict"]) == verdict, out
    _signal(e, wid, Signal[verdict], result=verdict, **({} if verdict == "PASS" else {"failed_criteria": ["g"]}))


def _the_stubs_pin(e, wid):
    return {p.command for c in e.parts_procedure(TaskId(wid)).get("g", ()) for p in c.check} & {CAT["command"]}


def _recut(e, wid):
    """The decomposer's repair: the question is open on `wid`, its mover the split's own, and its `reshape` unmaps the
    stub; the re-delivery was never refused meanwhile."""
    assert e.redelivery_refusal(e.graph.get_task(TaskId(wid))) is None, "the work's own repair was closed"
    assert dict(I.open_questions(e)).get(TaskId(wid)) == "repair", I.open_questions(e)
    assert f"{wid}.part" in I.what_contact_refuted(e, TaskId(wid))
    mover = I.system_mover(e, _Roster(), TaskId(wid), "repair")
    assert mover == str(e.graph.get_task(TaskId(wid)).assignee), mover
    ok, why = I.apply_move(e, TaskId(wid), "repair", mover, {
        "move": "reshape", "justification": "the stub's answer does not hold once cat is built",
        "unmap": [{"criterion_name": "g", "child_id": f"{wid}.part"}]})
    e.wait_idle()
    assert ok, why
    assert not _the_stubs_pin(e, wid), "the unmapped stub's check is still run over the whole"
    assert e.graph.get_task(TaskId(f"{wid}.part")).state == State.DONE
    assert dict(I.open_questions(e)).get(TaskId(wid)) != "repair"


def test_an_auto_root_failing_on_a_stubs_pin_is_re_cut_by_its_decomposer_and_then_passes():
    e = _engine()
    _whole(e, "root")
    assert _the_stubs_pin(e, "root")
    _delivered(e, "root")
    _verdict(e, "root", "FAIL")
    _recut(e, "root")
    _delivered(e, "root")
    _verdict(e, "root", "PASS")
    assert e.graph.get_task(TaskId("root")).state == State.DONE
    e.stop()


def test_below_the_root_the_contested_whole_is_re_cut_by_its_own_decomposer():
    """The same question one level down: the contested whole's split is its executor's, asked on the whole itself — not
    an escalation's `redecompose` to the parent's issuer, which drops the whole and keeps no stub's check to lift."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="exec-1")
    out = T.TOOLS["decompose"](e, "root", [{"task_id": "root.w", "covers": ["g"], "spec": {
        "description": "the whole", "criteria": [criterion("g", "G holds")]}}], accepted_risks=REGISTER)
    e.wait_idle()
    assert not any(isinstance(o, dict) and o.get("error") for o in out), out
    _whole(e, "root.w", parent="root")
    _delivered(e, "root.w", "tree-w")
    _verdict(e, "root.w", "FAIL")
    _recut(e, "root.w")
    # …the same files again: the re-cut moved what decides the whole's criterion, so the FAIL no longer stands on them
    _delivered(e, "root.w", "tree-w")
    _verdict(e, "root.w", "PASS")
    assert e.graph.get_task(TaskId("root.w")).state == State.DONE
    e.stop()
